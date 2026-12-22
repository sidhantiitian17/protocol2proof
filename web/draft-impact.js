/* Opening a protocol, version changes and dependants. All protocol text is written with textContent. */
import {make,titleOf,whyOf} from './study-draft.js';
const $=id=>document.getElementById('draft-'+id);
export const previousVersion=(versions,current)=>versions[versions.indexOf(current)-1]??null;
export function changeText(c){
 if(c.change==='unchanged')return 'Unchanged.';
 if(c.change==='added'||c.change==='removed')return (c.change==='added'?'Added. ':'Removed. ')+(c.after||c.before);
 if(c.change!=='changed'&&c.change!=='modified')return 'Unclassified change.';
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
 readingReport(null);
 if(!wired)wire();scope=next;for(const id of ['changes-body','impact-body'])$(id).dataset.run='';
 since=previousVersion([...document.getElementById('version').options].map(o=>o.value),next.version);
 $('changes').hidden=!since;$('changes').open=$('impact').open=false;$('changes-title').textContent=`Changes since version ${since}`;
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
 if(d.review_again.length)out.push(make('h3','Decisions to look at again'),list(d.review_again.map(i=>line(i.activity+':',i.changed.map(whyOf).join(', ')))));
 out.push(make('h3','What changed in the protocol'));if(!d.protocol.length)out.push(make('p','Nothing changed in the parts this view reads.'));
 for(const area of new Set(d.protocol.map(c=>c.area)))out.push(make('h4',area),list(d.protocol.filter(c=>c.area===area).map(c=>line(c.what+':',changeText(c)))));
 const unchanged=(d.protocol_all??[]).filter(c=>c.change==='unchanged');
 if(unchanged.length){const group=make('details');group.append(make('summary',unchanged.length+' unchanged protocol facts'),
  list(unchanged.map(c=>line(c.what+':',changeText(c)))));out.push(group)}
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
const TYPES={json:'application/json',pdf:'application/pdf',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'};
export const protocolType=name=>TYPES[String(name).toLowerCase().split('.').pop()]??null;
/* What was read from a Word or PDF protocol, what was cross-checked, and what the document does not say. */
export function readingReport(report){
 const box=$('read');box.replaceChildren();box.hidden=!report;if(!report)return;
 const list=(title,rows)=>{if(!rows.length)return;const ul=make('ul');ul.append(...rows.map(t=>make('li',t)));box.append(make('h4',title),ul)};
 box.append(make('h3',`Read from ${report.source}`),make('p',Object.entries(report.read).map(([k,n])=>`${n} ${k}`).join(', ')+'. Compare these with the document, then approve “Protocol read from '+report.source+'” in the review list.'));
 list('Checked',report.checked);list('Not in the document',report.open);
}
export function wireIntake(select){
 const button=$('open-file'),status=$('status');
 button.addEventListener('click',async()=>{
  const file=$('file').files[0];if(!file){status.textContent='Choose a protocol file first.';return}
  const type=protocolType(file.name);if(!type){status.textContent='Use a USDM JSON, Word (.docx) or PDF file.';return}
  button.disabled=true;status.textContent=type===TYPES.pdf?'Reading the PDF. This can take a minute…':'Reading the protocol…';readingReport(null);
  try{const r=await fetch('/api/study-draft/protocol',{method:'POST',headers:{'Content-Type':type},body:file}),body=await r.json().catch(()=>({}));
   if(!r.ok)throw Error(typeof body.detail==='string'?body.detail:'The file was not opened.');$('file').value='';await select(body);readingReport(body.report);
  }catch(e){status.textContent=e.message}finally{button.disabled=false}
 });
}
