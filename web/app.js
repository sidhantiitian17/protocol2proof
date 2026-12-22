import {setEngineeringScope} from './engineering-desk.js';
import {setDraftScope} from './study-draft.js';
import {wireIntake} from './draft-impact.js';
import {startWorkbench,showTools,sourceAction,discover} from './workbench.js';
import {families,rowsFor,summaries,findRows,pretty,stateOf,titleOf,evidenceFor,impactRows,endpoint,scopeCard,warningSummary,reviewReadiness} from './logic.js';
const $=id=>document.getElementById(id);
const make=(tag,value,cls)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;if(cls)n.className=cls;return n};
let data=null,selected=null,family='ecrf',seq=0;
const entries=v=>v&&typeof v==='object'&&!Array.isArray(v)?Object.entries(v):[];
const actual=v=>v!==null&&v!==undefined;
const tidy=s=>s.replaceAll('_',' ');
function meta(fields){const dl=make('dl',undefined,'meta');for(const [k,v] of fields){const wrap=make('div');wrap.append(make('dt',tidy(k)),make('dd',pretty(v)));dl.append(wrap)}return dl}
function openDetail(row,kind,focus){
 selected={row,kind};const panel=$('detail');panel.replaceChildren(make('p',kind,'eyebrow'),make('h3',titleOf(row)));
 panel.append(meta([['Record ID',row.id],['Classification',row.classification],['Review state',stateOf(row)],['Obligations',row.obligation_ids]]));
 if(kind==='Protocol obligation' && activeScope && data){
  const identity=selected,serial=seq,hash=data.source_binding?.protocol_sha256;
  const box=make('section'), action=make('button','Inspect occurrence scope','secondary');action.type='button';
  const result=make('div');result.setAttribute('aria-live','polite');box.append(action,result);panel.append(box);
  action.onclick=async()=>{action.disabled=true;result.textContent='Checking protocol links…';
   try{const res=await fetch(endpoint('occurrence-scope',activeScope.study,activeScope.version,{obligation_id:row.id}));
    if(!res.ok)throw Error('Scope unavailable');const packet=await res.json();
    if(identity!==selected||serial!==seq)return;const f=scopeCard(packet,row.id,hash),unknown='Not established';
    result.replaceChildren(meta([['Visit',f.encounter_id??unknown],['Epoch',f.epoch_id??unknown],['Linked condition',f.condition_id??unknown],
      ['Arm / cohort / patient population',unknown]]));
    result.append(make('p','Protocol scheduling evidence only. A linked condition is not proof of patient eligibility or sponsor form usage.','mini'));
    if(packet.row.unresolved_scope?.length)result.append(make('p','Unresolved qualifiers: do not use these facts to establish applicability.','mini'));
    for(const key of Object.keys(f)){if(!f[key])continue;for(const ptr of packet.row.facts[key].pointers){const x=make('div',ptr,'evidence');sourceAction(x,ptr);result.append(x);}}
   }catch{if(identity===selected&&serial===seq)result.textContent='Scope unavailable for this source. No applicability inferred.';}
   finally{action.disabled=false;}
  };
 }
 const context=['visit_label','source','route','target_day','condition','reason','review_reason'].filter(k=>actual(row[k]));
 if(context.length)panel.append(make('h4','Review context'),meta(context.map(k=>[k,row[k]])));
 panel.append(make('h4','Source evidence'));const evidence=evidenceFor(row);
 if(!evidence.length)panel.append(make('p','No evidence pointer supplied for this record.','mini'));
 for(const item of evidence){const q=make('div',undefined,'evidence');if(entries(item).length)q.append(meta(entries(item)));else q.textContent=pretty(item);sourceAction(q,item);panel.append(q)}
 const raw=make('details');raw.append(make('summary','Inspect full record'),make('pre',pretty(row)));panel.append(raw);
 for(const btn of document.querySelectorAll('.rowbtn'))btn.setAttribute('aria-pressed',String(btn.dataset.id===String(row.id)&&btn.dataset.kind===kind));
 if(focus)$('inspector-title').focus();
}
function list(target,rows,kind,unavailable){
 const ul=$(target);ul.replaceChildren();
 if(!rows?.length){ul.append(make('li',unavailable??'No rows in this selection.','empty'));return}
 for(const row of rows){const li=make('li'),button=make('button',undefined,'rowbtn');button.type='button';button.dataset.id=String(row.id);button.dataset.kind=kind;button.setAttribute('aria-pressed',String(selected?.row===row));
 button.append(make('span',String(row.id??'ID not supplied'),'rowid'),make('span',titleOf(row),'rowtitle'),make('span',stateOf(row),'tag'));
 button.addEventListener('click',()=>openDetail(row,kind,true));li.append(button);ul.append(li)}
}
function obligations(){
 const all=data?.study?.obligations;
 if(!Array.isArray(all)){list('obligations',[],'Protocol obligation','Obligation data unavailable.');return}
 const filtered=findRows(all,$('search').value,$('state').value);list('obligations',filtered,'Protocol obligation',all.length?'No matching obligations.':'No obligations returned.');
}
function artifacts(){
 const nav=$('families');nav.replaceChildren();
 for(const [key,label] of families){const b=make('button',label);b.type='button';b.setAttribute('aria-pressed',String(key===family));b.addEventListener('click',()=>{family=key;artifacts();const next=Array.from(nav.children).find(x=>x.getAttribute('aria-pressed')==='true');next?.focus()});nav.append(b)}
 const label=families.find(([k])=>k===family)[1];$('family-title').textContent=label+' · Draft rows';
 const rows=rowsFor(data,family);list('artifact-list',rows,label,rows===null?'Family unavailable in this response.':'No draft rows returned for this family.');
}
function disclosure(title,summary,value){const d=make('details'),s=make('summary',title);s.append(make('span',summary));d.append(s);
 if(actual(value))d.append(make('pre',pretty(value)));else d.append(make('p','No data supplied.','mini'));return d}
function checks(){
 const c=$('checks');c.replaceChildren();
 const v=data?.verification,delta=data?.comparison;
 const r=reviewReadiness(data);
 const unresolved=r.unresolved===null?'unresolved count not supplied':r.unresolved+' unresolved draft rows';
 c.append(disclosure('Draft readiness',r.clinical+' · '+unresolved,{status:data?.readiness?.status??'Not supplied',unresolved_draft_rows:r.unresolved,hold_reasons:r.blockers,source_binding:data?.source_binding??'Not supplied',m11_coverage:r.coverage}));
 c.append(disclosure('Structural and evidence checks',r.structure,v));
 if(data && activeScope && /^[a-f0-9]{64}$/.test(data.source_binding?.protocol_sha256)){
   const link=make('a','Open the study evidence ladder');link.href=endpoint('evidence-ladder/report',
     activeScope.study,activeScope.version,{protocol_sha256:data.source_binding.protocol_sha256});c.append(link);
 }
 const changed=Array.isArray(delta?.modified)?delta.modified.length:null;
 const impact=disclosure('Amendment impact',changed!==null?changed+' modified · inspect change list':(data&&$('version').value==='1'?'Original · no prior version':'Not supplied'),null);
 if(actual(delta)){
   const changes=impactRows(delta),ul=make('ul',undefined,'impact-list');
   impact.querySelector('p')?.remove();
   if(!changes.length)impact.append(make('p','No change rows supplied.','mini'));
   for(const r of changes){const li=make('li');li.append(make('strong',r.group+' · '+r.family),make('span',r.id),make('span',r.detail));ul.append(li)}if(changes.length)impact.append(ul);
   const raw=make('details');raw.append(make('summary','Comparison record'),make('pre',pretty(delta)));impact.append(raw);
 }
 c.append(impact);
 const w=warningSummary(data);
 const blurb=w.count===null?'Not supplied':w.count+' unique reported'+(w.supplied<2?' · partial warning sources':'');
 c.append(disclosure('Compiler warnings',blurb,w.count===null?null:w.entries));
}
function render(){
 const counts=summaries(data);
 for(const [id,x] of [['num-o',counts.obligations],['num-a',counts.artifacts],['num-f',data?counts.available:null]])$(id).textContent=x===null?'—':String(x);
 $('row-total-label').textContent=data&&counts.available<families.length?'artifact rows · total unknown':'artifact rows';
 $('study-name').textContent=data?.study?.study_id??'Not available';
 const all=Array.isArray(data?.study?.obligations)?data.study.obligations:[];
 const states=Array.from(new Set(all.map(stateOf).filter(v=>v!=='Not supplied'))).sort();const picker=$('state');picker.replaceChildren(new Option('All states',''));for(const v of states)picker.add(new Option(v,v));
 selected=null;$('detail').replaceChildren(make('p','Select a record to inspect.','mini'));if(all[0])openDetail(all[0],'Protocol obligation',false);obligations();artifacts();checks();
}
let activeScope=null;
async function load(scope){
 activeScope=scope;setEngineeringScope(scope,null);setDraftScope(scope);const current=++seq;data=null;render();$('retry').hidden=true;$('notice').textContent='Loading study records…';$('desk').setAttribute('aria-busy','true');
 try{const r=await fetch(endpoint('study',scope.study,scope.version),{headers:{Accept:'application/json'}});if(!r.ok)throw Error('HTTP '+r.status);
 const payload=await r.json();if(!payload?.study||typeof payload.study!=='object')throw Error('Invalid study response');
 if(current!==seq)return;data=payload;setEngineeringScope(scope,payload);render();showTools(data);$('notice').textContent='Showing '+String(payload.study.study_id??'study')+' · version '+String(payload.study.version??'not supplied')+'.';
 }catch(err){if(current!==seq)return;data=null;render();showTools(null);$('notice').textContent='Could not load this study ('+String(err.message)+'). No records are shown.';$('retry').hidden=false}
 finally{if(current===seq)$('desk').removeAttribute('aria-busy')}
}
$('retry').addEventListener('click',()=>activeScope?load(activeScope):discover());$('search').addEventListener('input',obligations);$('state').addEventListener('change',obligations);wireIntake(discover);startWorkbench(load);

if(document.getElementById('intake-doc'))import('./studio-intake.js').then(({wireStudioIntake,wireSheet})=>{wireStudioIntake(discover);wireSheet(discover)});
