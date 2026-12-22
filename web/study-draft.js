/* Suggested study build. All protocol and library text is written with textContent. */
import {refreshDependants,setImpactScope} from './draft-impact.js';
import {refreshValues,setValueScope} from './draft-values.js';
import {setPreviewScope} from './draft-preview.js';
import {setAskScope} from './draft-ask.js';
import {setAiScope} from './draft-ai.js';
import {setMapScope} from './draft-map.js';
const $=id=>document.getElementById('draft-'+id);
export const make=(tag,text,attrs={})=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);return n};
export const STATE={suggested:'Suggested',approved:'Locally approved',rejected:'Rejected',stale:'Review again'};
const WHY={activity:'activity description',concepts:'data concept',schedule:'visits',conditions:'conditions',eligibility:'eligibility criteria',suggestion:'suggested form',library:'library form'};
export function amendmentHint(item){
 if(!item.prior_version)return '';
 if(item.amendment_review==='eligible_for_reconfirmation')return `Relevant inputs unchanged since version ${item.prior_version}; a new decision is required for this version.`;
 if(item.amendment_review==='inputs_changed')return `Changed since version ${item.prior_version}: ${(item.amendment_changed||[]).map(k=>WHY[k]||k).join(', ')}. A new decision is required for this version.`;
 return '';
}
export const needsReview=item=>item.state==='suggested'||item.state==='stale';
export const filterItems=(items,show)=>items.filter(i=>show==='all'||(show==='todo'?needsReview(i):i.state===show));
export const shownForms=item=>item.state==='approved'?item.decision.forms:item.forms;
export function scoreText(item){return item.match_score==null?item.score_basis:`${Math.round(item.match_score*100)}% · ${item.score_basis}`}
export const titleOf=k=>TITLES[k]??k;
export const whyOf=k=>k==='new'?'new in this version':WHY[k]??k;
let scope=null,data=null,current=null,chosen=new Set(),seq=0,wired=false;
const url=(path,extra={})=>path+'?'+new URLSearchParams({study:scope.study,version:scope.version,...extra});
const say=text=>{$('status').textContent=text};
const formName=oid=>oid==='NEW'?'New study form':(f=>f?`${f.name} (${f.oid})`:oid)(data.forms.find(f=>f.oid===oid));

export async function setDraftScope(next){
 if(!wired)wire();scope=next;document.dispatchEvent(new CustomEvent('studio:queue',{detail:null}));setImpactScope(next);setValueScope(next,refresh);setAskScope(next);setPreviewScope(next);setMapScope(next);setAiScope(next,refresh);data=null;current=null;chosen=new Set();$('body').hidden=true;say('Loading the study draft…');await refresh();
}
async function refresh(){
 const mine=++seq,where=scope;
 try{const r=await fetch(url('/api/study-draft'));if(!r.ok)throw Error('HTTP '+r.status);const got=await r.json();if(mine!==seq||where!==scope)return false;
  if(!got.available){say(got.reason);return false}data=got;$('body').hidden=false;render();refreshDependants();refreshValues();return true;
 }catch(err){if(mine===seq)say('Could not load the study draft ('+err.message+').');return false}
}
async function send(items,reason=''){
 const r=await fetch(url('/api/study-draft/decisions'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reviewer:$('reviewer').value,reason,items})});
 if(r.ok)return true;const body=await r.json().catch(()=>({}));say(typeof body.detail==='string'?body.detail:'The decision was not saved.');return false;
}
function wire(){
 wired=true;$('filter').addEventListener('change',()=>{chosen.clear();render()});$('table').addEventListener('change',grid);
 $('select').addEventListener('click',()=>{if(chosen.size)chosen.clear();else for(const i of visible())if(i.bulk_ok&&needsReview(i))chosen.add(i.key);render()});
 $('bulk').addEventListener('click',async()=>{const picked=data.items.filter(i=>chosen.has(i.key));$('bulk').disabled=true;
  if(await send(picked.map(i=>({key:i.key,action:'approve',dep_hash:i.dep_hash})))){chosen.clear();if(await refresh())say(picked.length+' approved. Outputs updated.')}else $('bulk').disabled=false});
}
const visible=()=>filterItems(data.items,$('filter').value||'todo');
function render(){
 const f=$('filter'),keep=f.value||'todo';f.replaceChildren(...[['todo','To review'],['approved','Locally approved'],['stale','Review again'],['rejected','Rejected'],['all','All']].map(([v,t])=>make('option',`${t} (${filterItems(data.items,v).length})`,{value:v})));f.value=keep;
 const rows=visible(),left=data.items.filter(needsReview).length;if(!rows.some(i=>i.key===current))current=rows[0]?.key??null;
 say(left?`${data.items.length-left} of ${data.items.length} items reviewed.`:'All items are reviewed.');
 $('select').textContent=chosen.size?'Clear selection':'Select strong matches';$('bulk').textContent=chosen.size?`Approve ${chosen.size} selected`:'Approve selected';$('bulk').disabled=!chosen.size;
 $('items').replaceChildren(...rows.map(row));if(!rows.length)$('items').append(make('li','Nothing in this list.'));detail();tables();
 document.dispatchEvent(new CustomEvent('studio:queue',{detail:{scope,items:data.items.map(({kind,state})=>({kind,state})),open:data.open.map(o=>({'Blocks reviewed export':o['Blocks reviewed export']}))}}));
}
function row(i){
 const li=make('li');if(i.key===current)li.dataset.current='';
 if(i.bulk_ok&&needsReview(i)){const c=make('input',null,{type:'checkbox','aria-label':'Select '+i.activity});c.checked=chosen.has(i.key);c.addEventListener('change',()=>{c.checked?chosen.add(i.key):chosen.delete(i.key);render()});li.append(c)}else li.append(make('span'));
 const b=make('button',i.activity,{type:'button'});b.append(make('small',i.kind?'Study level':shownForms(i).map(formName).join(', ')||'No form suggested'));b.addEventListener('click',()=>{current=i.key;render();$('detail').scrollIntoView({block:'nearest'})});
 const tag=make('span',STATE[i.state],{class:'draft-tag'});tag.dataset.state=i.state;li.append(b,tag);return li;
}
function field(label,control){const l=make('label',label);l.append(control);return l}
function detail(){
 const box=$('detail'),i=data.items.find(x=>x.key===current);box.replaceChildren();if(!i)return;
 let forms=[...shownForms(i)];box.append(make('h3',i.activity));
 if(i.state==='suggested'&&amendmentHint(i))box.append(make('p',amendmentHint(i),{class:'hint'}));
 if(i.state==='stale')box.append(make('p',`Approved for version ${i.decision.version} by ${i.decision.reviewer}. Changed since: ${i.changed.map(k=>WHY[k]||k).join(', ')}.`,{class:'hint'}));
 if(i.state==='approved')box.append(make('p',`Local decision recorded as ${i.decision.reviewer} (self-declared). ${i.decision.reason}`,{class:'hint'}));
 const dl=make('dl');let last;const add=(k,v,s)=>{const d=make('dd',v);if(s)d.append(make('small',s));if(k!==last)dl.append(make('dt',k));last=k;dl.append(d)};
 if(!i.kind)add('Match',`${i.classification??'No suggestion'} · ${scoreText(i)}`);for(const e of i.evidence)add(e.kind,e.text,e.source);
 if(!i.kind)add('Visits',i.encounters.join(', ')||'No scheduled visit');if(i.alternatives.length)add('Also considered',i.alternatives.map(formName).join(', '));box.append(dl);
 const chips=make('div',null,{class:'draft-chips'}),extra=make('div'),pick=make('select'),name=make('input',null,{maxlength:80}),log=make('select'),why=make('textarea',null,{rows:2,maxlength:2000});
 name.value=i.decision?.new_name||i.new_name;log.append(...[['','Choose'],['no','One entry per visit'],['yes','Log form with repeating entries'],['pending','Leave pending']].map(([v,t])=>make('option',t,{value:v})));log.value=i.decision?.new_log||'';
 const change=make('textarea',null,{rows:2,maxlength:500});change.value=(i.state==='approved'?i.decision?.modification:i.modification)||'';
 pick.append(make('option','Add a form',{value:''}),make('option','New study form',{value:'NEW'}),...data.forms.map(f=>make('option',formName(f.oid),{value:f.oid})));
 const draw=()=>{chips.replaceChildren(...forms.map(f=>{const b=make('button',formName(f)+' ×',{type:'button',class:'secondary','aria-label':'Remove '+formName(f)});b.addEventListener('click',()=>{forms=forms.filter(x=>x!==f);draw()});return b}));if(!forms.length)chips.append(make('span','No form chosen'));extra.replaceChildren(...(forms.includes('NEW')?[field('New form name',name),field('How is the new form filled in?',log)]:[]),...(forms.some(f=>f!=='NEW')?[field('Study-specific change to the library form (leave blank to use it as it is)',change)]:[]))};
 pick.addEventListener('change',()=>{if(pick.value&&!forms.includes(pick.value))forms.push(pick.value);pick.value='';draw()});draw();
 const act=(text,action,cls)=>{const b=make('button',text,{type:'button',class:cls});b.addEventListener('click',async()=>{b.disabled=true;const e={key:i.key,action,dep_hash:i.dep_hash};if(action==='approve'&&!i.kind){e.forms=forms;if(forms.includes('NEW')){e.new_name=name.value;e.new_log=log.value}if(forms.some(f=>f!=='NEW'))e.modification=change.value.replace(/\s+/g,' ').trim()}
  const next=visible().filter(needsReview),at=next.findIndex(x=>x.key===i.key);if(await send([e],why.value)){if(at>=0)current=next[at+1]?.key??null;if(await refresh())say((action==='approve'?'Approved. ':'Rejected. ')+'Outputs updated.')}else b.disabled=false});return b};
 const actions=make('div',null,{class:'draft-actions'});actions.append(act(i.kind?'Approve':'Approve form','approve','primary'),act(i.kind?'Reject':'Reject suggestion','reject','secondary'));
 if(!i.kind)box.append(make('h4','Form'),chips,field('Add a form',pick),extra);
 box.append(field('Reason (needed if you change or reject the suggestion)',why),actions);
}
const TITLES={Forms:'eCRF forms',Fields:'eCRF fields',Codelists:'eCRF codelists',Visits:'Collation: visits',Form_by_Visit:'Collation: forms by visit',Form_Templates:'CDASH',EditChecks:'Edit checks',DMP_Items:'Data Management Plan',ReviewReports:'Review reports',SDTM_Datasets:'SDTM datasets',SDTM_Variables:'SDTM variables',SDTM_Codelists:'SDTM codelists',TestCases:'Edit check test cases',Endpoints:'Endpoints',New_Forms:'New forms: rationale',New_Form_Proposals:'New forms: proposed variables',New_SDTM_Metadata:'New forms: SDTM metadata',SDTM_TA:'SDTM trial arms',SDTM_TE:'SDTM trial elements',SDTM_TV:'SDTM trial visits',SDTM_TI:'SDTM eligibility criteria',SDTM_TS:'SDTM trial summary',DTA_Summary:'Vendor transfers: summary',DTA_Study:'Vendor transfers: study details',DTA_Concepts:'Vendor transfers: tests',DTA_Visit_Map:'Vendor transfers: visits',DTA_Requirements:'Vendor transfers: file rules',DTA_Variables:'Vendor transfers: variables',DTA_Reconciliation:'Vendor transfers: checks against EDC',DTA_Conversions:'Vendor transfers: unit conversions'};
function tables(){
 const s=$('table'),keep=s.value||'Form_by_Visit';s.replaceChildren(...Object.entries(data.tables).map(([k,t])=>make('option',`${TITLES[k]??k} (${t.total})`,{value:k})));s.value=keep;grid();
 $('download').href=url('/api/study-draft.xlsx',{scope:'draft'});const blocking=data.open.filter(o=>o['Blocks reviewed export']==='Yes');$('reviewed').href=url('/api/study-draft.xlsx',{scope:'reviewed'});$('reviewed').hidden=blocking.length>0;
 for(const id of ['package','package-top'])$(id)?.setAttribute('href',url('/api/study-draft/package.zip',{scope:'draft'}));$('package-reviewed').href=url('/api/study-draft/package.zip',{scope:'reviewed'});$('package-reviewed').hidden=blocking.length>0;$('design-file').href=url('/api/study-draft/trial-design.zip');quality();$('open-title').textContent=`Open items (${data.open.length})`+(blocking.length?`. ${blocking.length} must be settled before the reviewed download.`:'');
 $('open').replaceChildren(...data.open.map(o=>make('li',`${o.Activity}: ${o.Issue}`)),...data.unassigned.map(u=>make('li',`${formName(u.form)} is mentioned in the protocol but no activity uses it: “${u.text}”`)));
}
export const qualityCount=rows=>['Fix','Look at','Pass','Nothing to check'].map(r=>[r,rows.filter(q=>q.Result===r).length]);
function quality(){
 const [[,fix],[,look],[,pass],[,unassessed]]=qualityCount(data.quality);$('quality-title').textContent=`Automatic checks: ${fix} to fix, ${look} to look at, ${pass} passed, ${unassessed} not assessed`;
 const order=['Fix','Look at','Pass','Nothing to check'];$('quality-list').replaceChildren(...data.quality.filter(q=>order.includes(q.Result)).sort((a,b)=>order.indexOf(a.Result)-order.indexOf(b.Result)).map(q=>{
  const li=make('li');li.append(make('strong',`${q.Result}: `),document.createTextNode(q['What is checked']+(q.Problems?`. ${q.Problems} of ${q['Rows checked']}: ${q.Examples}${q.Problems>5?'; …':''}`:'')));return li}));
}
function grid(){
 const t=data.tables[$('table').value],table=make('table'),head=make('tr'),body=make('tbody');head.append(...t.columns.map(c=>make('th',c,{scope:'col'})));const thead=make('thead');thead.append(head);
 for(const r of t.rows){const tr=make('tr');tr.append(...r.map(v=>make('td',v==null?'':String(v))));body.append(tr)}table.append(thead,body);$('grid').replaceChildren(table);
 $('table-note').textContent=t.total>t.rows.length?`Showing ${t.rows.length} of ${t.total} rows. The download has all of them.`:`${t.total} rows.`;
}
