/* Opening a protocol, version changes and dependants. All protocol text is written with textContent. */
import {make,titleOf,whyOf} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
export const isWhatIf=v=>v.includes('-W');
export const previousVersion=(versions,current)=>{if(isWhatIf(current))return current.split('-W')[0];const real=versions.filter(v=>!isWhatIf(v));return real[real.indexOf(current)-1]??null};
export const tally=rows=>['added','removed','modified','unchanged'].map(k=>`${new Set(rows.filter(r=>r.change===k).map(r=>r.what)).size} ${k}`).join(', ');
export function changeText(c){
 if(c.change!=='modified')return (c.change==='added'?'Added. ':'Removed. ')+(c.after||c.before);
 if(c.aspect==='visits')return [c.before&&`No longer at: ${c.before}.`,c.after&&`Now also at: ${c.after}.`].filter(Boolean).join(' ');
 return `${c.aspect[0].toUpperCase()+c.aspect.slice(1)}: “${c.before||'blank'}” became “${c.after||'blank'}”`;
}
export const countText=o=>['added','changed','removed'].filter(k=>o[k]).map(k=>`${o[k]} ${k}`).join(', ');
export function byTeam(rows){const teams=new Map();for(const r of rows)teams.set(r.team,[...(teams.get(r.team)??[]),r]);return [...teams]}
let scope=null,since=null,wired=false,run=0;
const get=async(path,extra)=>{const r=await fetch(path+'?'+new URLSearchParams({study:scope.study,version:scope.version,...extra}));const body=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'HTTP '+r.status);return body};
const list=items=>{const ul=make('ul');ul.append(...items);return ul};
const line=(head,text)=>{const li=make('li');li.append(make('strong',head),document.createTextNode(text?' '+text:''));return li};

export function setImpactScope(next){
 if(!wired)wire();scope=next;for(const id of ['changes-body','impact-body'])$(id).dataset.run='';
 since=previousVersion([...document.getElementById('version').options].map(o=>o.value),next.version);
 $('changes').hidden=!since;$('changes').open=$('impact').open=false;$('no-changes').hidden=!!since;$('changes-title').textContent=`Changes since version ${since}`;
 $('changes-body').replaceChildren();$('impact-body').replaceChildren();$('subject').replaceChildren();
}
async function fill(box,work){
 const mine=box.dataset.run=String(++run);box.replaceChildren(make('p','Loading…',{class:'mini'}));
 try{const nodes=await work();if(mine===box.dataset.run)box.replaceChildren(...nodes)}catch(e){if(mine===box.dataset.run)box.replaceChildren(make('p',e.message,{class:'mini'}))}
}
async function changes(){
 const d=await get('/api/study-draft/changes',{since}),out=[];
 out.push(make('h3','Outputs and teams affected'));
 out.push(d.outputs.length?list(byTeam(d.outputs).map(([team,rows])=>line(team+':',rows.map(o=>`${titleOf(o.output)} (${countText(o)})`).join('; ')))):make('p','No draft output changes.'));
 if(d.review_again.length){const again=list(d.review_again.map(i=>line(i.activity+':',i.changed.map(whyOf).join(', '))));out.push(make('h3',`Decisions to look at again (${d.review_again.length})`));if(d.review_again.length>8){const more=make('details');more.append(make('summary','Show them'),again);out.push(more)}else out.push(again)}
 out.push(make('h3','Every protocol element'));
 for(const area of new Set(d.protocol.map(c=>c.area))){const rows=d.protocol.filter(c=>c.area===area),moved=rows.filter(c=>c.change!=='unchanged'),same=rows.filter(c=>c.change==='unchanged');
  out.push(make('h4',`${area}: ${tally(rows)}`));if(moved.length)out.push(list(moved.map(c=>line(c.what+':',changeText(c)))));
  if(same.length){const more=make('details');more.append(make('summary',`Unchanged (${same.length})`),list(same.map(c=>make('li',c.what))));out.push(more)}}
 return out;
}
async function subjects(){
 const {subjects}=await get('/api/study-draft/impact',{}),keep=$('subject').value;
 const groups=[['visit','Visits'],['endpoint','Endpoints'],['activity','Activities']].map(([kind,title])=>{const g=make('optgroup',null,{label:title});g.append(...subjects.filter(s=>s.kind===kind).map(s=>make('option',s.label,{value:kind+'|'+s.id})));return g});
 $('subject').replaceChildren(make('option','Choose',{value:''}),...groups);$('subject').value=keep;if($('subject').selectedIndex<0)$('subject').value='';
 return $('subject').value?dependants():[];
}
async function dependants(){
 const [kind,...rest]=$('subject').value.split('|'),{outputs}=await get('/api/study-draft/impact',{kind,id:rest.join('|')});
 if(!outputs.length)return [make('p','Nothing in the current draft depends on it.')];
 return byTeam(outputs).flatMap(([team,rows])=>[make('h4',team),list(rows.map(o=>line(`${titleOf(o.output)} (${o.rows}):`,o.examples.join('; ')+(o.rows>o.examples.length?'; …':''))))]);
}
export function refreshDependants(){if($('impact').open)fill($('impact-body'),subjects)}
function wire(){
 wired=true;
 $('changes').addEventListener('toggle',()=>{if($('changes').open)fill($('changes-body'),changes)});
 $('impact').addEventListener('toggle',()=>{refreshDependants()});
 $('subject').addEventListener('change',()=>fill($('impact-body'),async()=>$('subject').value?dependants():[]));
}
export function wireIntake(select){
 const input=$('file'),status=$('status');
 input.addEventListener('change',async()=>{
  const file=input.files[0];if(!file)return;input.disabled=true;status.textContent='Reading the protocol…';
  try{const r=await fetch('/api/study-draft/protocol',{method:'POST',headers:{'Content-Type':'application/json'},body:file}),body=await r.json().catch(()=>({}));
   if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The file was not opened.');await select(body);
  }catch(e){status.textContent=e.message}finally{input.disabled=false;input.value=''}
 });
}
