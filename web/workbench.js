import {comparisonStats,endpoint,makeDecision,pretty,studyChoices,nextVersion,draftChoices,watchResultInputs,conflictText,draftStateLabel,crosswalkAttestation,canAttestCrosswalk,reviewReadiness} from './logic.js';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const note=(id,msg)=>{$(id).textContent=msg};
const opts=(target,values,selected)=>{const select=$(target);select.replaceChildren(...values.map(([key,label])=>new Option(label,key)));if(values.some(([key])=>key===selected))select.value=selected;select.disabled=!values.length};
const asArray=v=>Array.isArray(v)?v:[];
let scenarioSerial=0;
let studies=[],build=null,queue=[],chosen=null,epoch=0,qSeq=0,loadStudy=null,scope=null,pageSize=30;
async function response(url,init={}){
 const r=await fetch(url,{...init,headers:{Accept:'application/json',...init.headers}});
 if(!r.ok){let detail='';try{const d=(await r.json()).detail;if(typeof d==='string')detail=d}catch{}const e=Error('HTTP '+r.status+(detail?': '+detail:''));e.status=r.status;e.code=detail;throw e}
 return r.json();
}
function request(route,extra={},init={}){if(!scope)throw Error('Select an available study.');return response(endpoint(route,scope.study,scope.version,extra),init)}
function versions(id,kind){const s=studies.find(s=>s.id===id);opts(kind,(s?.versions??[]).map(v=>[String(v),String(v)]));}
function resetDecision(){chosen=null;$('queue-evidence').replaceChildren();$('record-decision').disabled=true;note('chosen','Select a current queue item.');note('choice-guidance','');$('decision-form').reset();$('class-field').hidden=true}
function showDraftChoices(row){
 const allowed=draftChoices(row);
 for(const [id,permitted] of [['decision',allowed.decisions],['classification',allowed.classifications]]){
   for(const option of $(id).options)option.disabled=!!option.value&&!permitted.includes(option.value);
 }
 note('choice-guidance',allowed.decisions.length===1?'Only rejection is available: evidence is missing or blocked.':'A local draft decision is not clinical approval.');
}
function rawDisclosure(title,v){const d=el('details');d.append(el('summary',title),el('pre',pretty(v)));return d}
export async function startWorkbench(onLoad){
 loadStudy=onLoad;wire();
 await discover();
}
export async function discover(){
 note('notice','Loading registered local studies…');
 try{const result=await response('/api/studies');studies=studyChoices(result);if(!studies.length)throw Error('No versioned studies registered.');
 opts('study-picker',studies.map(x=>[x.id,x.label??x.id]),result.default_study);
 chooseStudy();
 }catch(e){scope=null;note('notice','Study catalogue unavailable: '+e.message);$('retry').hidden=false;$('export').hidden=true;}
}
function chooseStudy(){
 const current=$('study-picker').value;versions(current,'version');const alternatives=studies.filter(s=>s.id!==current);opts('other-study',alternatives.map(s=>[s.id,s.label??s.id]));versions($('other-study').value,'other-version');
 const source=studies.find(s=>s.id===current)?.source;note('study-source',source?'Source: '+String(source):'Source not labeled');switchVersion();
}
function switchVersion(){
 resetScenario(null);resetCrosswalk();
 epoch++;scope={study:$('study-picker').value,version:$('version').value};build=null;queue=[];pageSize=30;resetDecision();$('export').hidden=true;
 for(const id of ['lookup-result','comparison-result','queue','reconciliation','history-output','amend-output'])$(id).replaceChildren();
 for(const id of ['decision-status','lookup-status','comparison-status','amend-status'])note(id,'');
 $('amend-form').hidden=true;$('carry-confirm').checked=false;note('queue-status','Loading review queue…');opts('persona',[['','All teams']]);$('search').value='';loadStudy(scope);
}
export function showTools(payload){
 $('export').hidden=!payload||!scope;if(!$('export').hidden)$('export').href=endpoint('export',scope.study,scope.version);
 showReconciliation(payload?.reconciliation,payload?.source_binding);
 resetScenario(payload);
 const next=nextVersion(studies.find(s=>s.id===scope?.study)?.versions??[],scope?.version);$('amend-form').hidden=!payload||!next;if(next)note('carry-label','Confirm carry-forward from '+scope.version+' to '+next+'.');
 if(payload){loadQueue();loadCrosswalk()}else note('queue-status','No study build available.');
}
function showReconciliation(r,binding){
 const root=$('reconciliation');root.replaceChildren();
 if(!r||r.status==='not_provided'){root.append(el('p','No comparable M11 document was supplied for this version.','mini'));return}
 const coverage=reviewReadiness({reconciliation:r,source_binding:binding}).coverage;
 const summary=[coverage,r.scope].filter(Boolean).join(' · ');root.append(el('p',summary||'No reconciliation status supplied.','mini'));
 const counts=Object.entries(r.counts??{});if(counts.length&&coverage!=='Not evaluated: companion identity conflict')root.append(el('p',counts.map(([k,v])=>k.replaceAll('_',' ')+': '+v).join('  ·  ')));
 const issues=asArray(r.issues);if(issues.length){const ul=el('ul');for(const i of issues.slice(0,12)){ul.append(el('li',[i.code,i.docx_ref,i.message].filter(Boolean).join(' · ')))}root.append(ul);if(issues.length>12)root.append(el('p','Showing 12 of '+issues.length+' issues.','mini'))}
 root.append(rawDisclosure('Inspect all discrepancy and source evidence',r));
}
function drawQueue(){
 const list=$('queue');list.replaceChildren();
 for(const r of queue.slice(0,pageSize)){const li=el('li'),b=el('button',undefined,'queue-pick');b.type='button';b.setAttribute('aria-pressed',String(chosen===r));b.append(el('strong',String(r.family??'Unknown family')+' · '+draftStateLabel(r)),el('span',String(r.row_id??'ID not supplied')));
 b.addEventListener('click',()=>{resetDecision();chosen=r;showDraftChoices(r);note('decision-status','');note('chosen',[r.family,r.row_id,draftStateLabel(r)].filter(Boolean).join(' · '));$('record-decision').disabled=!(build&&r.expected_token&&r.row_id);const detail=$('queue-evidence');if(asArray(r.blockers).length)detail.append(el('p','Blockers: '+r.blockers.join(' · '),'mini'));detail.append(rawDisclosure('Inspect this row and evidence before deciding',{preview:r.preview,evidence:r.evidence,prior_decision:r.record}));drawQueue();$('decision').focus()});li.append(b);list.append(li)}
 if(queue.length>pageSize){const li=el('li'),b=el('button','Show more queue items','secondary');b.type='button';b.addEventListener('click',()=>{pageSize+=30;drawQueue()});li.append(b);list.append(li)}
}
async function loadQueue(){
 const token=++qSeq,at=epoch,persona=$('persona').value;build=null;queue=[];resetDecision();drawQueue();note('queue-status','Loading review queue…');
 try{const result=await request('queue',persona?{persona}:{});if(token!==qSeq||at!==epoch)return;
 if(!Array.isArray(result.rows))throw Error('Queue rows were not supplied.');
 build=result.build_id;queue=result.rows;opts('persona',[['','All teams'],...asArray(result.personas).map(x=>[x,x])],persona);
 note('queue-status',queue.length+' review items'+(persona?' for '+persona:'')+'.');drawQueue();
 }catch(e){if(token===qSeq&&at===epoch)note('queue-status','Queue unavailable: '+e.message)}
}
export function sourceAction(container,pointer){
 if(typeof pointer!=='string'||!pointer.startsWith('/')||!scope)return;
 const b=el('button','Read source excerpt','source-button'),out=el('div',undefined,'source-preview');b.type='button';out.setAttribute('role','status');container.append(b,out);
 b.addEventListener('click',async()=>{const at=epoch;b.disabled=true;out.textContent='Reading source…';
 try{const r=await request('source',{pointer});if(at!==epoch)return;
 if(r.pointer!==pointer||!Object.hasOwn(r,'value'))throw Error('Selected pointer was not returned.');
 out.replaceChildren(rawDisclosure('View cited value',r.value));out.firstElementChild.open=true;
 }catch(e){if(at===epoch)out.textContent='Source unavailable: '+e.message}finally{b.disabled=false}});
}
function resetScenario(payload){
 scenarioSerial++;const visits=new Map(),invalid=new Set();
 for(const r of asArray(payload?.study?.obligations)){
  if(!r.encounter_id)continue;
  const timing=[r.target_day,r.window_before,r.window_after];
  if(!timing.every(Number.isInteger)){invalid.add(r.encounter_id);continue;}
  const label=String(r.visit_label??r.encounter_id)+' · day '+r.target_day+' (−'+r.window_before+'/+'+r.window_after+')';
  if(visits.has(r.encounter_id)&&visits.get(r.encounter_id)!==label)invalid.add(r.encounter_id);
  else visits.set(r.encounter_id,label);
 }
 for(const id of invalid)visits.delete(id);
 opts('whatif-visit',[...visits]);$('whatif-run').disabled=!visits.size;
 $('whatif-output').replaceChildren();$('whatif-before').value='';$('whatif-after').value='';
 note('whatif-status',visits.size?'Enter the proposed window.':'No fixed, comparable encounter available.');
}
let mappingData=null,mappingSerial=0;
function resetCrosswalk(){
 mappingSerial++;mappingData=null;$('crosswalk-form').hidden=true;$('crosswalk-form').reset();
 for(const id of ['crosswalk-report','crosswalk-evidence','crosswalk-save-status'])$(id).replaceChildren();
 note('crosswalk-status','Loading mapping status…');
}
function selectedMapping(){
 return mappingData?.rows.find(row=>row.review_key===$('crosswalk-row').value);
}
function showMapping(){
 const row=selectedMapping();$('crosswalk-confirm').checked=false;$('crosswalk-reason').value='';
 $('crosswalk-save-status').replaceChildren();$('crosswalk-evidence').replaceChildren();
 if(row){const d=rawDisclosure('Review mapping and its source evidence',row);d.open=true;$('crosswalk-evidence').append(d);}
}
async function loadCrosswalk(){
 const at=epoch,t=++mappingSerial;
 try{
  const result=await request('crosswalk');if(at!==epoch||t!==mappingSerial)return;
  if(!Array.isArray(result.rows))throw Error('No mapping data supplied.');
  mappingData=result;const eligible=result.rows.filter(canAttestCrosswalk);
  note('crosswalk-status',result.scope==='not_configured'?'No crosswalk configured for this study.':result.rows.length+' mappings reported · '+eligible.length+' available for local attestation.');
  $('crosswalk-report').replaceChildren();if(result.rows.length)$('crosswalk-report').append(rawDisclosure('Inspect mapping states and evidence',result.rows));
  $('crosswalk-form').hidden=!eligible.length;
  if(eligible.length){opts('crosswalk-row',eligible.map(r=>[r.review_key,r.review_key]));showMapping();}
 }catch(e){if(at===epoch&&t===mappingSerial){mappingData=null;$('crosswalk-form').hidden=true;note('crosswalk-status','Mapping review unavailable: '+e.message);}}
}
function wire(){
 $('crosswalk-row').addEventListener('change',showMapping);
 $('crosswalk-form').addEventListener('submit',async e=>{
  e.preventDefault();const at=epoch,go=$('crosswalk-save');
  if(!$('crosswalk-confirm').checked||go.disabled)return;go.disabled=true;
  try{
   const body=crosswalkAttestation(mappingData?.build_id,selectedMapping(),$('crosswalk-reviewer').value,$('crosswalk-reason').value);
   await request('crosswalk-review',{}, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(at!==epoch)return;
   $('crosswalk-form').reset();await loadCrosswalk();if(at===epoch)note('crosswalk-status','Local review recorded. '+$('crosswalk-status').textContent);
  }catch(err){if(at===epoch)note('crosswalk-save-status','Not confirmed: '+err.message+'. Refresh the study before retrying.');}
  finally{go.disabled=false;}
 });
 const clearView=(output,status,message)=>{ $(output).replaceChildren();note(status,message) };
 const compare=watchResultInputs([[$('other-study'),'change'],[$('other-version'),'change']],()=>clearView('comparison-result','comparison-status','Selection changed. Compare again.'));
 const lookup=watchResultInputs([[$('question'),'input']],()=>clearView('lookup-result','lookup-status','Query changed. Find evidence again.'));
 const scenario=watchResultInputs([[$('whatif-visit'),'change'],[$('whatif-before'),'input'],[$('whatif-after'),'input']],()=>clearView('whatif-output','whatif-status','Inputs changed. Preview the new scenario.'));

 $('whatif-form').addEventListener('submit',async ev=>{
  ev.preventDefault();const at=epoch,t=++scenarioSerial,input=scenario.begin(),out=$('whatif-output');
  out.replaceChildren();note('whatif-status','Rebuilding hypothetical draft…');
  try{const body={encounter_id:$('whatif-visit').value,window_before:$('whatif-before').valueAsNumber,window_after:$('whatif-after').valueAsNumber};
   const r=await request('what-if',{}, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   if(at!==epoch||t!==scenarioSerial||!scenario.current(input))return;
   note('whatif-status',r.affected_rows.length+' affected rows · '+r.changes.unchanged+' rows with identical contents · '+r.review_indicators.length+' existing decisions flagged for review.');
   out.append(el('p','Affected teams: '+(r.affected_teams.join(', ')||'none')),rawDisclosure('Changed window checks',r.changed_checks),rawDisclosure('Affected rows and review indicators',{rows:r.affected_rows,review:r.review_indicators}));
  }catch(error){if(at===epoch&&t===scenarioSerial&&scenario.current(input))note('whatif-status','No scenario applied. Select a fixed encounter and a different valid window. '+error.message)}
 });
 $('history').addEventListener('click',async()=>{const at=epoch,out=$('history-output');out.textContent='Reading local history…';try{const r=await request('history');if(at!==epoch)return;if(!Array.isArray(r.history))throw Error('History unavailable');out.replaceChildren(rawDisclosure(r.history.length+' local decision event(s)',r.history))}catch(e){if(at===epoch)out.textContent=e.message}});
 $('amend-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,go=ev.currentTarget.querySelector('button'),next=nextVersion(studies.find(s=>s.id===scope?.study)?.versions??[],scope?.version);if(!next||!$('carry-confirm').checked||go.disabled)return;go.disabled=true;$('carry-confirm').checked=false;
 try{const r=await request('amend',{other_version:next},{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirm:true})});if(at!==epoch)return;note('amend-status','Carry-forward processed. Inspect the result for preserved and stale decisions.');$('amend-output').replaceChildren(rawDisclosure('Carry-forward result',r))}catch(e){if(at===epoch)note('amend-status','Carry-forward not confirmed: '+e.message)}finally{go.disabled=false}});

 $('study-picker').addEventListener('change',chooseStudy);$('version').addEventListener('change',switchVersion);$('other-study').addEventListener('change',()=>versions($('other-study').value,'other-version'));
 $('persona').addEventListener('change',()=>{pageSize=30;loadQueue()});$('decision').addEventListener('change',()=>{$('class-field').hidden=$('decision').value!=='reclassify'});
 $('decision-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,submit=$('record-decision');if(submit.disabled)return;submit.disabled=true;
 try{
 const body=makeDecision(build,chosen,{decision:$('decision').value,reviewer:$('reviewer').value,reason:$('reason').value,classification:$('classification').value});
 const result=await request('decision',{}, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(at!==epoch)return;
 if(!result||!Object.hasOwn(result,'decision'))throw Error('Decision receipt missing; check current queue before resubmitting.');
 note('decision-status','Local draft decision recorded: '+body.decision+' · '+body.row_id+'.');await loadQueue();
 }catch(e){if(at!==epoch)return;if(e.status===409){note('decision-status',conflictText(e.code));await loadQueue()}else{note('decision-status','Decision not confirmed: '+e.message);if(chosen)submit.disabled=false}}
 });
 $('comparison-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,t=compare.begin(),out=$('comparison-result');out.replaceChildren();note('comparison-status','Comparing study components…');
 try{const r=await request('compare',{other_study:$('other-study').value,other_version:$('other-version').value});if(at!==epoch||!compare.current(t))return;
 const counts=comparisonStats(r);note('comparison-status',counts?'Shared: '+counts.shared+' · only in selected study: '+counts.only_before+' · only in comparison: '+counts.only_after:'Component counts not supplied.');
 out.append(rawDisclosure('Inspect comparison evidence',r));
 }catch(e){if(at===epoch&&compare.current(t))note('comparison-status','Comparison unavailable: '+e.message)}});
 $('lookup-form').addEventListener('submit',async ev=>{ev.preventDefault();const at=epoch,t=lookup.begin(),out=$('lookup-result');out.replaceChildren();note('lookup-status','Looking for supporting records…');
 try{const r=await request('question',{q:$('question').value.trim()});if(at!==epoch||!lookup.current(t))return;
 const evidence=asArray(r.evidence),supported=r.status==='supported'&&evidence.length>0;
 note('lookup-status',supported?'Supported by cited study evidence.':'No supported answer for this query.');
 if(supported){if(r.answer)out.append(el('p',pretty(r.answer)));const ul=el('ul');for(const p of evidence){const li=el('li',pretty(p));sourceAction(li,p);ul.append(li)}out.append(ul);if(asArray(r.rows).length)out.append(rawDisclosure('Matching rows',r.rows))}
 }catch(e){if(at===epoch&&lookup.current(t))note('lookup-status','Lookup unavailable: '+e.message)}});
}
