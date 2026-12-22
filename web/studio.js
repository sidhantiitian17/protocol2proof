/* One workspace for a study build: what to do next, review, outputs, changes, lineage and questions. */
import {make,setDraftScope,onDraft,draftData,setRole,showTable,titleOf,needsReview,forRole,approveStrong,qualityCount} from './study-draft.js';
import {wireIntake,isWhatIf} from './draft-impact.js';
import {openAsk} from './draft-ask.js';
import {openLineage} from './draft-lineage.js';
import {openWhatIf} from './draft-whatif.js';
const $=id=>document.getElementById(id);
const TABS=[['overview','Overview'],['review','Review'],['outputs','Outputs'],['changes','Changes'],['lineage','Lineage'],['ask','Ask']];
const store={get:k=>{try{return localStorage.getItem('p2p-'+k)}catch{return null}},set:(k,v)=>{try{localStorage.setItem('p2p-'+k,v)}catch{}}};
let studies=[],role=null,ready=false;

export function nextStep(items,role){
 const mine=items.filter(i=>forRole(i,role)),todo=mine.filter(needsReview),strong=todo.filter(i=>i.bulk_ok).length,done=mine.length-todo.length;
 return {total:mine.length,done,strong,todo:todo.length,step:strong?'strong':todo.length?'review':items.some(needsReview)?'others':'download'};
}
export function versionLabel(v){return isWhatIf(v)?`${v.split('-W')[0]} what-if ${v.split('-W')[1]}`:v}
/* The first study that can be drafted, so nothing has to be chosen to start. */
export function firstStudy(list,wanted){return list.find(s=>s.id===wanted)??list.find(s=>s.source!=='synthetic')??list[0]}

function open(name){
 for(const [id] of TABS){const on=id===name;$('panel-'+id).hidden=!on;const t=$('tab-'+id);t.setAttribute('aria-selected',on);t.tabIndex=on?0:-1}
 if(name==='changes'){openWhatIf();if(!$('draft-changes').hidden)$('draft-changes').open=true}if(name==='ask')openAsk();if(name==='lineage')openLineage();
}
function tabs(){
 const bar=document.querySelector('.studio-tabs');
 bar.append(...TABS.map(([id,text])=>{const b=make('button',text,{type:'button',role:'tab',id:'tab-'+id,'aria-controls':'panel-'+id});b.addEventListener('click',()=>open(id));$('panel-'+id).setAttribute('aria-labelledby','tab-'+id);return b}));
 bar.addEventListener('keydown',e=>{const step={ArrowRight:1,ArrowLeft:-1}[e.key];if(!step)return;const at=TABS.findIndex(([id])=>$('tab-'+id).tabIndex===0),next=TABS[(at+step+TABS.length)%TABS.length][0];open(next);$('tab-'+next).focus()});
 open('overview');
}
const button=(text,cls,go)=>{const b=make('button',text,{type:'button',class:cls});b.addEventListener('click',go);return b};
const needName=go=>()=>{if($('draft-reviewer').value.trim())return go();$('draft-status').textContent='Enter your name first. It is kept with each decision.';$('draft-reviewer').focus()};
function overview(data){
 if(!data)return;const n=nextStep(data.items,role),all=data.items.length,left=data.items.filter(needsReview).length,actions=$('next-actions');
 $('tab-review').textContent=n.todo?`Review (${n.todo})`:'Review';
 $('next-progress').max=n.total||1;$('next-progress').value=n.done;$('next-title').textContent=n.todo?`${n.done} of ${n.total} reviewed`:n.step==='others'?'Your part is done':'Everything is reviewed';actions.replaceChildren();
 if(n.step==='strong'){$('next-text').textContent=`${n.strong} suggestions are strong matches to library forms. Approve them together, then look at the other ${n.todo-n.strong}.`;actions.append(button(`Approve ${n.strong} strong matches`,'primary',needName(approveStrong)),button('Review one by one','secondary',()=>open('review')))}
 if(n.step==='review'){$('next-text').textContent=`${n.todo} need your own look. Each shows its evidence.`;actions.append(button('Review the next one','primary',()=>open('review')))}
 if(n.step==='others')$('next-text').textContent=`${left} of ${all} items are waiting for other roles.`;
 if(n.step==='download'){$('next-text').textContent=$('draft-reviewed').hidden?'A few decisions still have open points. See Open items under Outputs.':'The reviewed workbook has every output, decision and source.';
  if(!$('draft-reviewed').hidden)actions.append(button('Download reviewed workbook','primary',()=>$('draft-reviewed').click()))}
 $('role-title').textContent=role&&role.id!=='all'?`For the ${role.name}`:'Main outputs';
 $('role-outputs').replaceChildren(...(role?.outputs??[]).map(k=>{const b=button('','studio-card',()=>{showTable(k);open('outputs')});b.append(make('strong',String(data.tables[k].total)),make('span',titleOf(k)));return b}));
 const list=[],add=(text,label,go)=>{const li=make('li',text+' ');li.append(button(label,'link',go));list.push(li)},[[,fix],[,look]]=qualityCount(data.quality);
 if(fix+look)add(`Automatic checks found ${fix} to fix and ${look} to look at.`,'See checks',()=>{open('outputs');$('draft-quality').open=true;$('draft-quality').scrollIntoView()});
 if(data.values_open)add(`${data.values_open} values are not in the protocol or library.`,'Fill them in',()=>{open('review');$('draft-values').open=true;$('draft-values').scrollIntoView()});
 if(data.since)add(`This version can be compared with ${versionLabel(data.since)}.`,'See what changed',()=>open('changes'));
 if(!list.length)list.push(make('li','Nothing.'));$('attention').replaceChildren(...list);
 $('studio-whatif').hidden=!data.what_if;if(data.what_if){$('studio-whatif').textContent=`What-if, not a protocol version. ${data.what_if}. `;$('studio-whatif').append(button('Close it','link',closeWhatIf))}
}
async function closeWhatIf(){
 const study=$('study-picker').value,version=$('version').value;const r=await fetch('/api/study-draft/what-if?'+new URLSearchParams({study,version}),{method:'DELETE'});
 if(r.ok)await load({study,version:version.split('-W')[0]});else $('draft-status').textContent='The what-if was not closed.';
}
function pickVersion(study,version){
 $('version').replaceChildren(...study.versions.map(v=>make('option',versionLabel(v),{value:v})));$('version').value=study.versions.includes(version)?version:study.versions[0];
 const others=studies.filter(s=>s.source!=='synthetic'&&s.id!==study.id);$('draft-other').replaceChildren(make('option',others.length?'Choose':'No other study is open',{value:''}),...others.map(s=>make('option',s.label,{value:s.id+'|'+s.versions[0]})));
 store.set('study',study.id);return setDraftScope({study:study.id,version:$('version').value});
}
async function load(pick){
 try{const r=await fetch('/api/studies');if(!r.ok)throw Error('HTTP '+r.status);studies=(await r.json()).studies}catch(e){$('draft-status').textContent='The studies could not be loaded ('+e.message+').';return}
 const can=studies.filter(s=>s.source!=='synthetic'),list=can.length?can:studies,study=firstStudy(list,pick?.study??store.get('study'));
 $('study-picker').replaceChildren(...list.map(s=>make('option',s.label,{value:s.id})));$('study-picker').value=study.id;await pickVersion(study,pick?.version);
}
function roles(data){
 if(!data||ready)return;ready=true;$('role').replaceChildren(...data.personas.map(p=>make('option',p.name,{value:p.id})));
 const saved=store.get('role');$('role').value=data.personas.some(p=>p.id===saved)?saved:data.personas[0].id;choose();
}
function choose(){role=draftData().personas.find(p=>p.id===$('role').value);store.set('role',role.id);setRole(role);overview(draftData())}
export function start(){
 tabs();$('draft-reviewer').value=store.get('name')??'';$('draft-reviewer').addEventListener('change',()=>store.set('name',$('draft-reviewer').value.trim()));
 $('study-picker').addEventListener('change',()=>{open('overview');pickVersion(studies.find(s=>s.id===$('study-picker').value))});
 $('version').addEventListener('change',()=>setDraftScope({study:$('study-picker').value,version:$('version').value}));$('role').addEventListener('change',choose);
 onDraft(roles);onDraft(overview);wireIntake(async pick=>{open('overview');await load(pick)});document.addEventListener('p2p-version',async e=>{await load(e.detail);open('changes')});load();
}
if(typeof document!=='undefined'&&document.querySelector('.studio'))start();
